"use client";

import { ScanSearch } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AppFrame } from "@/components/seshat/app-frame";
import { GithubMark } from "@/components/seshat/github-mark";
import { InstallAppButton } from "@/components/seshat/install-app-button";
import { EmptyState, ErrorText, PageHeader } from "@/components/seshat/page-parts";
import { useSession } from "@/components/seshat/session";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import {
  post, put, type FlagsmithProject, type GitHubSyncResult, type Integration, type Repository,
  type RepositoryProjectLinkResult, type ScanResult,
} from "@/lib/api";
import { plural, timeAgo } from "@/lib/format";
import { describeSync, flagsmithConnection } from "@/lib/integrations";

function RepositoriesView() {
  const { workspace } = useSession();
  const repos = useData<Repository[]>("/api/repositories");
  const integrations = useData<Integration[]>("/api/integrations");
  const flagsmith = flagsmithConnection(integrations.data);
  const projects = useData<FlagsmithProject[]>(
    flagsmith?.has_secret ? `/api/integrations/${flagsmith.id}/flagsmith/projects` : null);
  const [results, setResults] = useState<Record<string, ScanResult>>({});
  const { busy, run } = useAction();

  const projectName = (id: number | null) =>
    id === null ? null : projects.data?.find((p) => p.id === id)?.name ?? `#${id}`;

  async function linkProject(repo: Repository, projectId: number) {
    if (projectId === repo.flagsmith_project_id) return;
    const r = await run(`link:${repo.id}`, () => put<RepositoryProjectLinkResult>(
      `/api/repositories/${repo.id}/flagsmith-project`, { flagsmith_project_id: projectId }));
    if (!r) return;
    if (r.sync) toast.success(`${repo.full_name} now uses “${r.flagsmith_project_name}” (${describeSync(r.sync)}). Scan to find its flags in code.`);
    if (r.sync_error) toast.error(r.sync_error);
    repos.reload();
  }

  async function importRepos() {
    const r = await run("import", () => post<GitHubSyncResult>("/api/github/sync"),
      (r) => `${plural(r.repositories.length, "repository", "repositories")} from GitHub` +
        (r.repositories_added ? `, ${r.repositories_added} new` : ""));
    if (!r) return;
    if (r.projects_created.length) toast.success(`Created Flagsmith projects: ${r.projects_created.join(", ")}`);
    r.project_errors.forEach((e) => toast.error(e));
    repos.reload();
    integrations.reload();
    projects.reload();  // the import may have created Flagsmith projects
  }

  async function scan(repo: Repository) {
    const r = await run(`scan:${repo.id}`, () => post<ScanResult>(`/api/repositories/${repo.id}/scan`),
      (r) => `Scanned ${plural(r.files_scanned, "file")} in ${repo.full_name}: ${plural(r.references, "flag reference")}`);
    if (!r) return;
    setResults((m) => ({ ...m, [repo.id]: r }));
    repos.reload();
  }

  return (
    <div className="max-w-5xl px-6 py-6">
      <PageHeader
        title="Repositories"
        description={<>
          Repositories the GitHub App can read in {workspace?.name}. Each one is linked to a Flagsmith project:
          an existing one with a matching name, otherwise a new one. If a repository&apos;s flags live in a
          different project, choose it below. Scanning finds every place a flag&apos;s key appears in the
          default branch.
        </>}
        actions={<>
          <InstallAppButton variant="secondary"><GithubMark /> Choose repositories</InstallAppButton>
          <Button onClick={importRepos} disabled={busy !== null}>{busy === "import" ? "Importing…" : "Import from GitHub"}</Button>
        </>}
      />

      <ErrorText error={repos.error ?? projects.error} />
      {repos.data?.length === 0 && (
        <EmptyState title="No repositories yet"
          action={<Button onClick={importRepos} disabled={busy !== null}>Import from GitHub</Button>}>
          Import the repositories you gave the GitHub App access to.
        </EmptyState>
      )}

      {repos.data && repos.data.length > 0 && (
        <Table className="mt-6">
          <TableHeader>
            <TableRow>
              <TableHead>Repository</TableHead>
              <TableHead>Flagsmith project</TableHead>
              <TableHead>Last scan</TableHead>
              <TableHead className="text-right">Scan</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {repos.data.map((r) => {
              const res = results[r.id];
              return (
                <TableRow key={r.id}>
                  <TableCell>
                    <a href={`https://github.com/${r.full_name}`} target="_blank" rel="noreferrer"
                      className="font-medium hover:underline">{r.full_name}</a>
                    <span className="block text-xs text-muted-foreground">{r.default_branch}</span>
                  </TableCell>
                  <TableCell>
                    {projects.data ? (
                      <Select value={r.flagsmith_project_id} disabled={busy !== null}
                        onValueChange={(v) => { if (v != null) linkProject(r, Number(v)); }}>
                        <SelectTrigger className="w-56" aria-label={`Flagsmith project for ${r.full_name}`}>
                          <SelectValue placeholder="Choose a project">
                            {(v: number | null) => (busy === `link:${r.id}` ? "Linking…" : projectName(v) ?? "Choose a project")}
                          </SelectValue>
                        </SelectTrigger>
                        <SelectContent>
                          {[...projects.data].sort((a, b) => a.name.localeCompare(b.name)).map((p) => (
                            <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    ) : r.flagsmith_project_id !== null
                      ? <span>{projectName(r.flagsmith_project_id)}</span>
                      : <span className="text-muted-foreground">
                          {flagsmith?.has_secret ? "Not linked yet" : "Connect Flagsmith on Connections to link a project"}
                        </span>}
                  </TableCell>
                  <TableCell>
                    {timeAgo(r.last_scanned_at)}
                    {res && (
                      <span className="block text-xs text-muted-foreground">
                        {plural(res.files_scanned, "file")}, {res.flags.map((f) => `${f.flag} ×${f.references}`).join(", ") || "no flags found"}
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-right">
                    <Button size="sm" variant="secondary" className="gap-2" disabled={busy !== null || !r.installation_id}
                      title={r.installation_id ? undefined : "Not shared with the GitHub App: choose it on GitHub, then import"}
                      onClick={() => scan(r)}>
                      <ScanSearch className="size-4" aria-hidden />
                      {busy === `scan:${r.id}` ? "Scanning…" : "Scan"}
                    </Button>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
    </div>
  );
}

export default function RepositoriesPage() {
  return <AppFrame><RepositoriesView /></AppFrame>;
}
