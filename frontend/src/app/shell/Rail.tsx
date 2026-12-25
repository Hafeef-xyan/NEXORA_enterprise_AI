import { Link } from "@tanstack/react-router";
import { Plus, Search } from "lucide-react";
import { lazy, Suspense, useId } from "react";

import { ConversationList } from "@/features/assistant/ConversationList";
import { useUser } from "@/features/auth/useSession";
import { MOD_KEY, MOD_KEY_ARIA } from "@/lib/platform";
import { buttonClass, Kbd, NexoraMark } from "@/ui";

import { navFor, type NavItem } from "../navigation";
import { AccountMenu } from "./AccountMenu";

// After the first load: the screen comes first.
const AlertsBadge = lazy(() => import("@/features/alerts/AlertsBadge"));

interface RailProps {
  onSearch: () => void;
  /** Called after a link is followed: closes the drawer on phones. */
  onNavigate?: () => void;
}

/** The left rail: a new conversation, search, the screens this user may
 * open, their conversations, and the account menu. Built from the
 * user's permissions. */
export function Rail({ onSearch, onNavigate }: RailProps) {
  const user = useUser();
  const adminHeadingId = useId();
  const items = navFor(user);
  // The assistant's home is the "New conversation" link above the list.
  const workspace = items.filter((item) => item.section === "workspace" && item.to !== "/");
  const admin = items.filter((item) => item.section === "admin");

  return (
    <div className="flex h-full flex-col bg-bg">
      <div className="flex h-14 shrink-0 items-center px-4">
        <Link to="/" onClick={onNavigate} aria-label="NEXORA home" className="rounded-sm">
          <NexoraMark />
        </Link>
      </div>

      <div className="flex flex-col gap-2 px-3">
        <Link
          to="/"
          onClick={onNavigate}
          className={buttonClass({ variant: "secondary", className: "w-full justify-start" })}
        >
          <Plus aria-hidden="true" className="size-4" />
          New conversation
        </Link>
        <button
          type="button"
          onClick={onSearch}
          aria-keyshortcuts={`${MOD_KEY_ARIA}+K`}
          className="flex h-9 w-full items-center gap-2 rounded-md border border-rule bg-surface px-2.5 text-ui text-ink-3 transition-colors hover:border-rule-strong hover:text-ink-2 pointer-coarse:h-11"
        >
          <Search aria-hidden="true" className="size-4 shrink-0" />
          {/* Named for what it searches (a screen may have its own
              Search), with the visible word first so speech control
              users can say what they see (WCAG 2.5.3). */}
          <span className="flex-1 text-left">
            Search<span className="sr-only"> NEXORA</span>
          </span>
          <span className="pointer-coarse:hidden" aria-hidden="true">
            <Kbd>{MOD_KEY} K</Kbd>
          </span>
        </button>
      </div>

      <div className="mt-5 flex-1 overflow-y-auto px-3 pb-4">
        <nav aria-label="Main">
          <NavList items={workspace} onNavigate={onNavigate} />
          {admin.length > 0 && (
            <section aria-labelledby={adminHeadingId} className="mt-6">
              <h2
                id={adminHeadingId}
                className="px-2.5 pb-1.5 font-sans text-caption font-medium text-ink-3"
              >
                Admin
              </h2>
              <NavList items={admin} onNavigate={onNavigate} />
            </section>
          )}
        </nav>
        <ConversationList onNavigate={onNavigate} />
      </div>

      <div className="shrink-0 border-t border-rule p-2">
        <AccountMenu onNavigate={onNavigate} />
      </div>
    </div>
  );
}

function NavList({ items, onNavigate }: { items: NavItem[]; onNavigate?: () => void }) {
  return (
    <ul className="flex flex-col gap-0.5">
      {items.map((item) => {
        const Icon = item.icon;
        return (
          <li key={item.to}>
            <Link
              to={item.to}
              activeOptions={{ exact: item.to === "/" }}
              onClick={onNavigate}
              className={
                "group flex h-8 items-center gap-2.5 rounded-md px-2.5 text-ui text-ink-2 " +
                "transition-colors duration-150 hover:bg-sunk hover:text-ink pointer-coarse:h-11 " +
                "data-[status=active]:bg-surface data-[status=active]:font-medium " +
                "data-[status=active]:text-ink data-[status=active]:shadow-[inset_0_0_0_1px_var(--nx-rule)]"
              }
            >
              <Icon
                aria-hidden="true"
                className="size-4 shrink-0 text-ink-3 group-data-[status=active]:text-brand"
              />
              {item.label}
              {item.to === "/alerts" && (
                <Suspense fallback={null}>
                  <AlertsBadge />
                </Suspense>
              )}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
