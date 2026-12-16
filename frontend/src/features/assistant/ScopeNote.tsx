import { MapPin } from "lucide-react";

import { branchSummary, isLimited } from "@/features/auth/branch-scope";
import { useUser } from "@/features/auth/useSession";

/** Under the composer, for people whose answers cover only some
 * branches: the figures they get are not company-wide. Hidden for
 * every-branch access, where it would only be noise. */
export function ScopeNote() {
  const { access } = useUser();
  if (!isLimited(access)) return null;

  return (
    <p className="flex items-start gap-1.5 text-caption text-ink-3">
      <MapPin aria-hidden="true" className="mt-px size-3.5 shrink-0" />
      <span>
        Figures cover {access.branches.length === 0 ? "no branch yet" : branchSummary(access)} only,
        as your access allows.
      </span>
    </p>
  );
}
