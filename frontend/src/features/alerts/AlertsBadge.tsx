import { useAlerts } from "./alerts";

/** How many alerts are new, beside "Alerts" in the side menu. It says
 * nothing while loading or when the check fails: the page does. */
export default function AlertsBadge() {
  const { fresh } = useAlerts();
  if (fresh.length === 0) return null;
  return (
    <>
      {" "}
      <span className="ml-auto rounded-full bg-attention-soft px-2 text-caption font-medium text-attention tabular-nums">
        {fresh.length} <span className="sr-only">new</span>
      </span>
    </>
  );
}
