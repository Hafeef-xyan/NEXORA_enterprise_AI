import { cx } from "@/lib/cx";

/** Up to two initials from a username or name: "anika.s" -> "AS". */
function initials(name: string): string {
  const parts = name.split(/[\s._@-]+/).filter(Boolean);
  const [first = "", second] = parts;
  const letters = second ? `${first[0] ?? ""}${second[0] ?? ""}` : first.slice(0, 2);
  return letters.toUpperCase();
}

/** Initials in a circle. Decorative: the name is always shown next
 * to it, so screen readers skip it. */
export function Avatar({ name, className }: { name: string; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cx(
        "flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-soft",
        "text-label font-semibold text-brand",
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}
