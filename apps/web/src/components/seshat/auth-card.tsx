"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { signInWithGitHub } from "@/lib/auth";
import { supabase } from "@/lib/supabase";
import { GithubMark } from "./github-mark";
import { Spinner } from "./spinner";
import { Wordmark } from "./wordmark";

type Mode = "login" | "signup";

const COPY = {
  signup: {
    title: "Create your Seshat account",
    lead: "Seshat finds the Flagsmith flags your code no longer needs and drafts the pull requests that remove them.",
    action: "Sign up with GitHub",
    switchText: "Already have an account?",
    switchLabel: "Log in",
    switchHref: "/login",
  },
  login: {
    title: "Log in to Seshat",
    lead: "Use the GitHub account you signed up with. Your workspaces follow the GitHub App installations it can see.",
    action: "Log in with GitHub",
    switchText: "New to Seshat?",
    switchLabel: "Create an account",
    switchHref: "/signup",
  },
} as const;

/** What happens after sign-up, so the GitHub redirect is not a surprise. */
const NEXT_STEPS = [
  { title: "Sign in with GitHub", body: "Seshat sees your GitHub name and email address." },
  { title: "Install the GitHub App", body: "Pick the account and the repositories Seshat may read." },
  { title: "Connect Flagsmith", body: "Add a Flagsmith key and your flags land on the board." },
];

/** The sign-up and log-in card. Both start the same GitHub sign-in; the first one creates the account. */
export function AuthCard({ mode }: { mode: Mode }) {
  const copy = COPY[mode];
  const router = useRouter();
  const returnedError = useSearchParams().get("error");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already signed in: straight to the board.
  useEffect(() => {
    void supabase.auth.getSession().then(({ data }) => { if (data.session) router.replace("/"); });
  }, [router]);

  const start = async () => {
    setPending(true);
    setError(null);
    const message = await signInWithGitHub();
    // Only reached when the redirect could not start.
    if (message) { setError(message); setPending(false); }
  };

  const shown = error ?? returnedError;

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-16 items-center justify-between px-6">
        <Link href="/welcome" className="rounded-sm" aria-label="Seshat home"><Wordmark className="text-lg" /></Link>
        <Link href={copy.switchHref}
          className="inline-flex h-11 items-center rounded-md px-3 text-sm text-muted-foreground transition-colors hover:text-foreground">
          {copy.switchLabel}
        </Link>
      </header>

      <main className="grid flex-1 place-items-center px-6 pb-16">
        <div className="w-full max-w-[26rem] animate-in fade-in-0 slide-in-from-bottom-1 duration-300">
          <section aria-labelledby="auth-h" className="rounded-xl border border-border bg-card p-8 max-sm:p-6">
            <h1 id="auth-h" className="text-2xl font-medium tracking-tight">{copy.title}</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{copy.lead}</p>

            <Button size="lg" className="mt-7 h-11 w-full gap-2 text-[0.9375rem]" onClick={start} disabled={pending}
              aria-describedby={shown ? "auth-error" : undefined}>
              {pending ? <><Spinner /> Taking you to GitHub</> : <><GithubMark /> {copy.action}</>}
            </Button>

            {shown && (
              <p id="auth-error" role="alert" className="mt-3 text-sm text-[var(--tone-bad)]">
                GitHub sign-in didn&apos;t finish: {shown}
              </p>
            )}

            {mode === "signup" && (
              <ol className="mt-8 space-y-4 border-t border-border pt-6">
                {NEXT_STEPS.map((s, i) => (
                  <li key={s.title} className="flex gap-3">
                    <span aria-hidden
                      className="grid size-6 shrink-0 place-items-center rounded-full border border-border font-mono text-xs text-muted-foreground">
                      {i + 1}
                    </span>
                    <div>
                      <p className="text-sm font-medium">{s.title}</p>
                      <p className="mt-0.5 text-sm text-muted-foreground">{s.body}</p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </section>

          <p className="mt-6 text-center text-sm text-muted-foreground">
            {copy.switchText}{" "}
            <Link href={copy.switchHref}
              className="group inline-flex items-center gap-1 font-medium text-foreground underline-offset-4 hover:underline">
              {copy.switchLabel}
              <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden />
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
