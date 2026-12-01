import type { LucideIcon } from "lucide-react";

/** A screen's title, what it's for, and its main actions. */
export function PageHeader({ title, description, actions }: {
  title: string; description?: React.ReactNode; actions?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-medium tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-[65ch] text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

/** What a list shows when it has nothing in it yet, and how to fill it. */
export function EmptyState({ icon: Icon, title, children, action }: {
  icon?: LucideIcon; title: string; children?: React.ReactNode; action?: React.ReactNode;
}) {
  return (
    <div className="mt-10 rounded-md border border-dashed border-border px-6 py-10 text-center">
      {Icon && <Icon className="mx-auto size-6 text-muted-foreground" aria-hidden />}
      <p className={`font-medium ${Icon ? "mt-2" : ""}`}>{title}</p>
      {children && <p className="mt-1 text-muted-foreground">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** A load error, shown where the data would be. */
export function ErrorText({ error, className = "mt-6" }: { error: string | null | undefined; className?: string }) {
  return error ? <p className={`text-sm text-destructive ${className}`}>{error}</p> : null;
}
