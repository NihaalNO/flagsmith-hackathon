"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useAction } from "@/components/seshat/use-action";
import { useData } from "@/components/seshat/use-data";
import { post, type Flag, type Repository } from "@/lib/api";

const LOCAL = "local"; // the Select's value for "not in Flagsmith"

/** Create a flag in a repository's Flagsmith project (or only in Seshat). */
export function NewFlagDialog({ open, onOpenChange, onCreated }: {
  open: boolean; onOpenChange: (o: boolean) => void; onCreated: (f: Flag) => void;
}) {
  const repos = useData<Repository[]>(open ? "/api/repositories" : null);
  const withProject = (repos.data ?? []).filter((r) => r.flagsmith_project_id !== null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [owner, setOwner] = useState("");
  const [chosen, setChosen] = useState<string | null>(null);   // null: the first repository with a project
  const target = chosen ?? withProject[0]?.id ?? LOCAL;
  const { busy, run } = useAction();

  async function create(e: React.FormEvent) {
    e.preventDefault();
    const repositoryId = target === LOCAL ? null : target;
    const flag = await run("create", () => post<Flag>("/api/flags", {
      name, description: description || null, owner: owner || null, repository_id: repositoryId,
    }), (f) => (repositoryId ? `Created ${f.name} in Flagsmith` : `Created ${f.name}`));
    if (flag) {
      onCreated(flag);
      onOpenChange(false);
      setName(""); setDescription(""); setOwner(""); setChosen(null);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={create} className="space-y-4">
          <DialogHeader>
            <DialogTitle>New flag</DialogTitle>
            <DialogDescription>
              Created in the repository&apos;s Flagsmith project first, then tracked here.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="nf-name">Key</Label>
            <Input id="nf-name" required value={name} onChange={(e) => setName(e.target.value)}
              placeholder="new_checkout" className="font-mono" autoComplete="off" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="nf-desc">What it controls</Label>
            <Input id="nf-desc" value={description} onChange={(e) => setDescription(e.target.value)}
              placeholder="New checkout flow for logged-in users" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="nf-owner">Owner</Label>
            <Input id="nf-owner" value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="payments-team" />
          </div>
          <div className="space-y-1.5">
            <Label id="nf-where">Where</Label>
            <Select value={target} onValueChange={(v) => setChosen(String(v))}>
              <SelectTrigger className="w-full" aria-labelledby="nf-where">
                <SelectValue>
                  {(v: string) => withProject.find((r) => r.id === v)?.full_name ?? "Seshat only (not in Flagsmith)"}
                </SelectValue>
              </SelectTrigger>
              <SelectContent>
                {withProject.map((r) => <SelectItem key={r.id} value={r.id}>{r.full_name}</SelectItem>)}
                <SelectItem value={LOCAL}>Seshat only (not in Flagsmith)</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <DialogFooter>
            <Button type="submit" disabled={busy !== null || !name}>{busy ? "Creating…" : "Create flag"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
