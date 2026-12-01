"use client";

import { Button } from "@/components/ui/button";
import { useSession } from "./session";

/** Opens the GitHub App's install page (choose accounts and repositories). Hidden when the
 *  API has no GitHub App configured. */
export function InstallAppButton({ children, variant = "default", size, className = "" }: {
  children: React.ReactNode; variant?: "default" | "secondary"; size?: "lg"; className?: string;
}) {
  const { list } = useSession();
  if (!list?.install_url) return null;
  return (
    <Button variant={variant} size={size} className={`gap-2 ${className}`} nativeButton={false}
      render={<a href={list.install_url} target="_blank" rel="noreferrer" />}>
      {children}
    </Button>
  );
}
