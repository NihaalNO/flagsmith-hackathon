/** The Seshat mark: the initial on a small accent tile, as on the landing page. */
export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-medium tracking-tight ${className}`}>
      <span aria-hidden className="grid size-[1em] place-items-center rounded-[4px] bg-primary text-[0.62em] font-semibold text-primary-foreground">
        S
      </span>
      Seshat
    </span>
  );
}
