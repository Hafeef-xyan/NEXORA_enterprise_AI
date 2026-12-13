import { Link, Outlet } from "@tanstack/react-router";
import { Menu as MenuIcon, Search } from "lucide-react";
import { useEffect, useState } from "react";

import { Dialog, DrawerContent, IconButton, NexoraMark } from "@/ui";

import { CommandMenu } from "./CommandMenu";
import { Rail } from "./Rail";

/** The frame around every signed-in screen: the rail on wide screens,
 * a top bar with a navigation drawer on narrow ones, and Ctrl K. */
export function AppShell() {
  const [searchOpen, setSearchOpen] = useState(false);
  const [navOpen, setNavOpen] = useState(false);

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

      <CommandMenu open={searchOpen} onOpenChange={setSearchOpen} />
    </div>
  );
}
