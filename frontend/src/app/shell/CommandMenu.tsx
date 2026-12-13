import { useNavigate } from "@tanstack/react-router";
import { Command } from "cmdk";
import {
  Check,
  LogOut,
  MessageSquare,
  Monitor,
  Moon,
  Plus,
  Search,
  Sun,
  type LucideIcon,
} from "lucide-react";
import { Dialog as RadixDialog } from "radix-ui";
import { useState, type ReactNode } from "react";

import { useConversations } from "@/features/assistant/queries";
import { useUser } from "@/features/auth/useSession";
import { useSignOut } from "@/features/auth/useSignOut";
import { Kbd, useTheme, type ThemePreference } from "@/ui";

import { navFor } from "../navigation";

const THEMES: readonly { value: ThemePreference; label: string; icon: LucideIcon }[] = [
  { value: "system", label: "Use system theme", icon: Monitor },
  { value: "light", label: "Light theme", icon: Sun },
  { value: "dark", label: "Dark theme", icon: Moon },
];

/**
 * Match when every typed word starts a word of the item's label or
 * keywords: "aud" finds Audit log, "dark" finds Dark theme. cmdk's
 * default fuzzy match also picks letters across words, which in a short
 * menu of screens surprises more than it helps ("audit" found Account).
 * Label matches rank above keyword matches.
 */
function matchWordStarts(value: string, search: string, keywords: string[] = []): number {
  const terms = search.toLowerCase().split(/\s+/).filter(Boolean);
  if (terms.length === 0) return 1;
  const labelWords = value.toLowerCase().split(/\s+/);
  const allWords = [...labelWords, ...keywords.flatMap((k) => k.toLowerCase().split(/\s+/))];
  const matches = (words: string[]) =>
    terms.every((term) => words.some((word) => word.startsWith(term)));
  if (matches(labelWords)) return 1;
  return matches(allWords) ? 0.5 : 0;
}

/** Conversations listed before anything is typed; typing searches all. */
const RECENT_CONVERSATIONS = 5;

/** Ctrl K (⌘K): start a conversation, reopen one by its title, jump to
 * any screen this user may open, switch theme, sign out. */
export function CommandMenu({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const user = useUser();
  const navigate = useNavigate();
  const signOut = useSignOut();
  const { preference, setPreference } = useTheme();
  const conversations = useConversations();
  const [search, setSearch] = useState("");
  const listed = search.trim()
    ? (conversations.data ?? [])
    : (conversations.data ?? []).slice(0, RECENT_CONVERSATIONS);

  function run(action: () => void) {
    onOpenChange(false);
    setSearch("");
    action();
  }

  return (
    <RadixDialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next) setSearch("");
        onOpenChange(next);
      }}
    >
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-50 bg-overlay data-[state=open]:animate-fade-in data-[state=closed]:animate-fade-out" />
        <RadixDialog.Content
          aria-describedby={undefined}
          className={
            "fixed top-[12vh] left-1/2 z-50 w-[calc(100vw-2rem)] max-w-xl -translate-x-1/2 " +
            "overflow-hidden rounded-lg border border-rule bg-surface text-ink shadow-float " +
            "focus:outline-none data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out"
          }
        >
          <RadixDialog.Title className="sr-only">Search NEXORA</RadixDialog.Title>
          <Command label="Search conversations, screens and actions" loop filter={matchWordStarts}>
            <div className="flex items-center gap-2.5 border-b border-rule px-4">
              <Search aria-hidden="true" className="size-4 shrink-0 text-ink-3" />
              <Command.Input
                value={search}
                onValueChange={setSearch}
                placeholder="Search conversations, screens and actions"
                className="h-12 flex-1 bg-transparent text-body text-ink outline-none placeholder:text-ink-3 pointer-coarse:text-touch"
              />
            </div>
            <Command.List
              className={
                "max-h-[min(360px,60vh)] overflow-y-auto p-2 " +
                "**:[[cmdk-group-heading]]:px-2.5 **:[[cmdk-group-heading]]:pt-2 " +
                "**:[[cmdk-group-heading]]:pb-1 **:[[cmdk-group-heading]]:text-caption " +
                "**:[[cmdk-group-heading]]:font-medium **:[[cmdk-group-heading]]:text-ink-3"
              }
            >
              <Command.Empty className="px-3 py-8 text-center text-ui text-ink-3">
                Nothing matches. Try a screen name, like “account”.
              </Command.Empty>

              <Command.Group heading="Assistant">
                <Item
                  value="New conversation"
                  keywords={["ask", "question", "assistant", "chat"]}
                  icon={Plus}
                  onSelect={() => run(() => void navigate({ to: "/" }))}
                >
                  New conversation
                </Item>
              </Command.Group>

              {listed.length > 0 && (
                <Command.Group heading={search.trim() ? "Conversations" : "Recent conversations"}>
                  {listed.map((conversation) => (
                    <Item
                      key={conversation.id}
                      // Titles can repeat; the id keeps each entry distinct.
                      value={`${conversation.title} \u2063${conversation.id}`}
                      icon={MessageSquare}
                      onSelect={() =>
                        run(
                          () =>
                            void navigate({
                              to: "/conversations/$conversationId",
                              params: { conversationId: conversation.id },
                            }),
                        )
                      }
                    >
                      <span className="block truncate">{conversation.title}</span>
                    </Item>
                  ))}
                </Command.Group>
              )}

              <Command.Group heading="Go to">
                {navFor(user)
                  .filter((item) => item.to !== "/")
                  .map((item) => (
                    <Item
                      key={item.to}
                      value={item.label}
                      keywords={item.keywords ? [...item.keywords] : undefined}
                      icon={item.icon}
                      onSelect={() => run(() => void navigate({ to: item.to }))}
                    >
                      {item.label}
                    </Item>
                  ))}
              </Command.Group>

              <Command.Group heading="Theme">
                {THEMES.map((theme) => (
                  <Item
                    key={theme.value}
                    value={theme.label}
                    keywords={["appearance", "dark mode", "light mode"]}
                    icon={theme.icon}
                    onSelect={() => run(() => setPreference(theme.value))}
                    trailing={
                      preference === theme.value ? (
                        <Check aria-label="Current" className="size-4 text-brand" />
                      ) : null
                    }
                  >
                    {theme.label}
                  </Item>
                ))}
              </Command.Group>

              <Command.Group heading="Session">
                <Item
                  value="Sign out"
                  keywords={["log out", "logout"]}
                  icon={LogOut}
                  onSelect={() => run(() => void signOut())}
                >
                  Sign out
                </Item>
              </Command.Group>
            </Command.List>
            <footer
              aria-hidden="true"
              className="flex items-center gap-4 border-t border-rule px-4 py-2.5 text-caption text-ink-3 pointer-coarse:hidden"
            >
              <span className="flex items-center gap-1.5">
                <Kbd>↑</Kbd>
                <Kbd>↓</Kbd> to move
              </span>
              <span className="flex items-center gap-1.5">
                <Kbd>Enter</Kbd> to open
              </span>
              <span className="flex items-center gap-1.5">
                <Kbd>Esc</Kbd> to close
              </span>
            </footer>
          </Command>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

function Item({
  value,
  keywords,
  icon: Icon,
  onSelect,
  trailing,
  children,
}: {
  value: string;
  keywords?: string[];
  icon: LucideIcon;
  onSelect: () => void;
  trailing?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Command.Item
      value={value}
      keywords={keywords}
      onSelect={onSelect}
      className="flex h-9 cursor-default items-center gap-2.5 rounded-md px-2.5 text-ui text-ink select-none data-[selected=true]:bg-sunk pointer-coarse:h-11"
    >
      <Icon aria-hidden="true" className="size-4 shrink-0 text-ink-3" />
      <span className="min-w-0 flex-1">{children}</span>
      {trailing}
    </Command.Item>
  );
}
