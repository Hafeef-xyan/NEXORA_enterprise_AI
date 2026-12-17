import { Link, Outlet } from "@tanstack/react-router";
import { Menu as MenuIcon, Search } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";

import { useSession } from "@/features/auth/useSession";
import { Dialog, DrawerContent, IconButton, NexoraMark } from "@/ui";

import { Rail } from "./Rail";

// The search palette (and cmdk with it) stays off the first page load:
// it is fetched once the screen is idle, so Ctrl K still opens at once.
const loadCommandMenu = () => import("./CommandMenu");
const CommandMenu = lazy(() =>
  loadCommandMenu().then((module) => ({ default: module.CommandMenu })),
);

/** The frame around every signed-in screen, while someone is signed in.
 *
 * Signing out ends the session at once, and React renders again before
 * the router's redirect to sign-in runs; in that gap every screen's
 * useUser() would throw. So the shell renders nothing until the
 * redirect lands. */
export function AppShell() {
  const signedIn = useSession().status === "signed-in";
  return signedIn ? <SignedInShell /> : null;
}

/** The rail on wide screens, a top bar with a navigation drawer on
 * narrow ones, and Ctrl K. */
function SignedInShell() {
  const [searchOpen, setSearchOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  // Mounted from the first open on, so it can animate closed.
  const [searchUsed, setSearchUsed] = useState(false);
  if (searchOpen && !searchUsed) setSearchUsed(true);

  useEffect(() => {
    // Safari has no requestIdleCallback; a short timeout does the same.
    const idle = window.requestIdleCallback ?? ((callback: () => void) => setTimeout(callback, 1));
    idle(() => void loadCommandMenu());
  }, []);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setNavOpen(false);
        setSearchOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function openSearch() {
    setNavOpen(false);
    setSearchOpen(true);
  }

  return (
    <div className="flex min-h-dvh">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-surface px-3 py-2 text-ui font-medium text-ink shadow-float focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>

      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 border-r border-rule lg:block">
        <Rail onSearch={openSearch} />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-1 border-b border-rule bg-bg px-2 lg:hidden">
          <IconButton
            label="Open navigation"
            icon={<MenuIcon aria-hidden="true" className="size-5" />}
            onClick={() => setNavOpen(true)}
          />
          <Link to="/" aria-label="NEXORA home" className="rounded-sm px-1">
            <NexoraMark />
          </Link>
          <span className="flex-1" />
          <IconButton
            label="Search NEXORA"
            icon={<Search aria-hidden="true" className="size-5" />}
            onClick={openSearch}
          />
        </header>

        <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
          <Outlet />
        </main>
      </div>

      <Dialog open={navOpen} onOpenChange={setNavOpen}>
        <DrawerContent side="left" width="sm" title="Navigation" hideHeader>
          <Rail onSearch={openSearch} onNavigate={() => setNavOpen(false)} />
        </DrawerContent>
      </Dialog>

      {searchUsed && (
        <Suspense fallback={null}>
          <CommandMenu open={searchOpen} onOpenChange={setSearchOpen} />
        </Suspense>
      )}
    </div>
  );
}
