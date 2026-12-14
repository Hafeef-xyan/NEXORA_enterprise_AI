import { useNavigate } from "@tanstack/react-router";
import { ChevronsUpDown, LogOut, Monitor, Moon, Sun, UserRound } from "lucide-react";

import { roleSummary } from "@/features/auth/permissions";
import { useUser } from "@/features/auth/useSession";
import { useSignOut } from "@/features/auth/useSignOut";
import {
  Avatar,
  Menu,
  MenuContent,
  MenuItem,
  MenuLabel,
  MenuRadioGroup,
  MenuRadioItem,
  MenuSeparator,
  MenuTrigger,
  useTheme,
  type ThemePreference,
} from "@/ui";

/** Who is signed in, with the account page, theme and sign-out. */
export function AccountMenu({ onNavigate }: { onNavigate?: () => void }) {
  const user = useUser();
  const navigate = useNavigate();
  const signOut = useSignOut();
  const { preference, setPreference } = useTheme();
  const role = roleSummary(user);

  return (
    <Menu>
      <MenuTrigger asChild>
        <button
          type="button"
          className="flex w-full items-center gap-2.5 rounded-md p-2 text-left transition-colors hover:bg-sunk data-[state=open]:bg-sunk"
        >
          <Avatar name={user.username} />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-ui font-medium text-ink">{user.username}</span>
            <span className="block truncate text-caption text-ink-3">{role}</span>
            {/* Named by what it shows, then what it is, so speech
                control users can say the visible name (WCAG 2.5.3). */}
            <span className="sr-only">, account menu</span>
          </span>
          <ChevronsUpDown aria-hidden="true" className="size-4 shrink-0 text-ink-3" />
        </button>
      </MenuTrigger>
      <MenuContent side="top" align="start" className="w-(--radix-dropdown-menu-trigger-width)">
        <MenuLabel className="truncate">{user.email}</MenuLabel>
        <MenuItem
          icon={<UserRound aria-hidden="true" />}
          onSelect={() => {
            onNavigate?.();
            void navigate({ to: "/account" });
          }}
        >
          Account
        </MenuItem>
        <MenuSeparator />
        <MenuLabel>Theme</MenuLabel>
        <MenuRadioGroup
          value={preference}
          onValueChange={(value) => setPreference(value as ThemePreference)}
        >
          <MenuRadioItem value="system" icon={<Monitor aria-hidden="true" />}>
            System
          </MenuRadioItem>
          <MenuRadioItem value="light" icon={<Sun aria-hidden="true" />}>
            Light
          </MenuRadioItem>
          <MenuRadioItem value="dark" icon={<Moon aria-hidden="true" />}>
            Dark
          </MenuRadioItem>
        </MenuRadioGroup>
        <MenuSeparator />
        <MenuItem icon={<LogOut aria-hidden="true" />} onSelect={() => void signOut()}>
          Sign out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
