import { Page, PageHeader, EmptyState } from "@/ui";

import { navItem, type NavPath } from "../navigation";

const SECTION_LABELS = { workspace: "Workspace", admin: "Admin", account: "Account" } as const;

/** A screen whose route, guard and navigation exist, and whose content
 * arrives in a later phase. Says so plainly instead of faking data. */
export function UpcomingScreen({ path, summary }: { path: NavPath; summary: string }) {
  const item = navItem(path);
  const Icon = item.icon;
  return (
    <Page title={item.label} width="wide">
      <PageHeader eyebrow={SECTION_LABELS[item.section]} title={item.label} description={summary} />
      <EmptyState
        className="mt-10 rounded-lg border border-dashed border-rule-strong"
        icon={<Icon aria-hidden="true" />}
        title="Not built yet"
        description="This screen is planned for a later update of the NEXORA app."
      />
    </Page>
  );
}
