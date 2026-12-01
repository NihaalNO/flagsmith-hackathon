/** Text formatting shared by every screen. */

function elapsed(iso: string): { value: number; unit: "s" | "min" | "h" | "d" } {
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return { value: s, unit: "s" };
  const m = Math.round(s / 60);
  if (m < 60) return { value: m, unit: "min" };
  const h = Math.round(m / 60);
  return h < 24 ? { value: h, unit: "h" } : { value: Math.round(h / 24), unit: "d" };
}

/** "5 min ago", "3 d ago", or the date when it's over a month. */
export function timeAgo(iso: string | null): string {
  if (!iso) return "never";
  const e = elapsed(iso);
  if (e.unit === "s") return "just now";
  return e.unit === "d" && e.value >= 30 ? new Date(iso).toLocaleDateString() : `${e.value} ${e.unit} ago`;
}

/** How long something has lasted: "5 min", "3 d", "less than a minute". */
export function duration(iso: string): string {
  const e = elapsed(iso);
  return e.unit === "s" ? "less than a minute" : `${e.value} ${e.unit}`;
}

/** "1 flag", "3 flags"; pass the plural when it isn't the singular plus "s". */
export function plural(n: number, singular: string, pluralForm = `${singular}s`): string {
  return `${n} ${n === 1 ? singular : pluralForm}`;
}

export const percent = (x: number | null | undefined, digits = 1) =>
  x == null ? "—" : `${(x * 100).toFixed(digits)}%`;

export const points = (x: number | null | undefined) =>
  x == null ? "—" : `${x >= 0 ? "+" : ""}${(x * 100).toFixed(2)} pts`;

export const pValue = (x: number | null | undefined) =>
  x == null ? "—" : x < 0.001 ? "<0.001" : x.toFixed(3);
