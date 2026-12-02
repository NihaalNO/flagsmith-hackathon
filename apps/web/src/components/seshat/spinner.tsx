/** A small ring that turns: work under way. Rests (as a ring) under reduced motion. */
export function Spinner({ className = "size-4" }: { className?: string }) {
  return (
    <span aria-hidden
      className={`inline-block shrink-0 animate-spin rounded-full border-2 border-current border-r-transparent motion-reduce:animate-none ${className}`} />
  );
}
