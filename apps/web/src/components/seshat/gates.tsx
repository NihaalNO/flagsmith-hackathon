"use client";

import { Check, RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { GithubMark } from "./github-mark";
import { authErrorFromUrl, signInWithGitHub } from "@/lib/auth";
import { InstallAppButton } from "./install-app-button";
import { Spinner } from "./spinner";
import { useSession } from "./session";
import { Wordmark } from "./wordmark";

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center px-6">
      <div className="w-full max-w-md">{children}</div>
    </main>
  );
}

/** The steps between opening the app and seeing the board, in order. */
const BOOT_STEPS = [
  { id: "session", label: "Opening Seshat", slow: "Restoring your session takes longer than usual." },
  { id: "github", label: "Checking GitHub access", slow: "GitHub is slow to answer. Your workspaces load when it does." },
] as const;
export type BootStep = (typeof BOOT_STEPS)[number]["id"];

/** Seconds before a step counts as slow and says so. */
const SLOW_AFTER_MS = 8000;

/**
 * The boot screen: the steps done, the one under way and the ones still to come. It fades in
 * after a short delay, so a fast start shows nothing at all.
 */
export function Booting({ step }: { step: BootStep }) {
  const current = BOOT_STEPS.findIndex((s) => s.id === step);
  const [slowStep, setSlowStep] = useState<BootStep | null>(null);
  useEffect(() => {
    const t = window.setTimeout(() => setSlowStep(step), SLOW_AFTER_MS);
    return () => window.clearTimeout(t);
  }, [step]);

  return (
    <Frame>
      <div className="boot-enter">
        <Wordmark className="text-xl" />
        <ol className="mt-8 space-y-3" aria-label="Starting Seshat">
          {BOOT_STEPS.map((s, i) => {
            const state = i < current ? "done" : i === current ? "active" : "todo";
            return (
              <li key={s.id} className="flex items-center gap-3 text-sm" aria-current={state === "active" ? "step" : undefined}>
                <span className="grid size-5 place-items-center">
                  {state === "done" && <Check className="size-4 text-primary" aria-hidden />}
                  {state === "active" && <Spinner className="size-4 text-primary" />}
                  {state === "todo" && <span aria-hidden className="size-1.5 rounded-full bg-muted-foreground/40" />}
                </span>
                <span className={state === "active" ? "text-foreground" : "text-muted-foreground"}>
                  {s.label}
                  <span className="sr-only">{state === "done" ? " (done)" : state === "todo" ? " (to come)" : ""}</span>
                </span>
              </li>
            );
          })}
        </ol>
        <p role="status" className="mt-6 min-h-5 text-sm text-muted-foreground">
          {slowStep === step ? BOOT_STEPS[current].slow : <span className="sr-only">{BOOT_STEPS[current].label}</span>}
        </p>
      </div>
    </Frame>
  );
}

/** One line of work under way, for the moments outside the boot steps (the GitHub redirect). */
export function Working({ label }: { label: string }) {
  return (
    <Frame>
      <p role="status" className="boot-enter flex items-center gap-3 text-sm text-muted-foreground">
        <Spinner className="size-4 text-primary" /> {label}
      </p>
    </Frame>
  );
}

/**
 * Signed out at the app. A sign-in that came back with an error goes to the log-in card, which
 * shows it; the old landing links (?signin=github) still start GitHub sign-in; anything else
 * goes to the landing page.
 */
export function SignIn() {
  const router = useRouter();
  const started = useRef(false);
  const [redirecting, setRedirecting] = useState(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const url = new URL(window.location.href);
    const error = authErrorFromUrl(url);
    if (error) router.replace(`/login?error=${encodeURIComponent(error)}`);
    else if (url.searchParams.get("signin") === "github") {
      queueMicrotask(() => setRedirecting(true));
      void signInWithGitHub().then((message) => {
        if (message) router.replace(`/login?error=${encodeURIComponent(message)}`);
      });
    } else window.location.replace("/welcome");
  }, [router]);
  return redirecting ? <Working label="Taking you to GitHub" /> : <Booting step="session" />;
}

export function InstallApp() {
  const { list, refreshWorkspaces, signOut } = useSession();
  return (
    <Frame>
      <Wordmark className="text-2xl" />
      <h1 className="mt-6 text-3xl font-medium tracking-tight">Connect your GitHub account</h1>
      <p className="mt-3 leading-relaxed text-muted-foreground">
        Install the Seshat GitHub App on your personal account or an organization. Each account gets its own
        workspace; people in the same organization share it.
      </p>
      <div className="mt-8 flex flex-wrap gap-3">
        <InstallAppButton size="lg"><GithubMark /> Install GitHub App</InstallAppButton>
        <Button size="lg" variant="secondary" className="gap-2" onClick={refreshWorkspaces}>
          <RefreshCw className="size-4" aria-hidden /> I&apos;ve installed it
        </Button>
      </div>
      {list?.warnings.map((w) => <p key={w} className="mt-4 text-sm text-[var(--tone-bad)]">{w}</p>)}
      <button className="mt-10 text-sm text-muted-foreground underline-offset-4 hover:underline" onClick={signOut}>
        Sign out
      </button>
    </Frame>
  );
}

export function PickWorkspace() {
  const { list, chooseWorkspace } = useSession();
  return (
    <Frame>
      <h1 className="text-3xl font-medium tracking-tight">Choose a workspace</h1>
      <ul className="mt-6 divide-y divide-border rounded-md border border-border">
        {list?.workspaces.map((w) => (
          <li key={w.id}>
            <button className="flex w-full items-center justify-between px-4 py-3 text-left hover:bg-accent"
              onClick={() => chooseWorkspace(w.id)}>
              <span className="font-medium">{w.name}</span>
              <span className="text-sm text-muted-foreground">
                {w.github_account_type === "Organization" ? "Organization" : "Personal"}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Frame>
  );
}

export function ApiDown({ message }: { message: string }) {
  const { refreshWorkspaces } = useSession();
  return (
    <Frame>
      <h1 className="text-2xl font-medium tracking-tight">Seshat can&apos;t reach its server</h1>
      <p className="mt-3 text-muted-foreground">{message}</p>
      <Button className="mt-6" onClick={refreshWorkspaces}>Try again</Button>
    </Frame>
  );
}
