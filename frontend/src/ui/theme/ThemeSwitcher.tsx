import { Monitor, Moon, Sun } from "lucide-react";

import { SegmentedControl, type SegmentOption } from "../SegmentedControl";
import type { ThemePreference } from "./theme";
import { useTheme } from "./useTheme";

const options: ReadonlyArray<SegmentOption<ThemePreference>> = [
  { value: "system", label: "System", icon: <Monitor aria-hidden="true" className="size-3.5" /> },
  { value: "light", label: "Light", icon: <Sun aria-hidden="true" className="size-3.5" /> },
  { value: "dark", label: "Dark", icon: <Moon aria-hidden="true" className="size-3.5" /> },
];

export function ThemeSwitcher({ compact = false }: { compact?: boolean }) {
  const { preference, setPreference } = useTheme();
  return (
    <SegmentedControl
      label="Theme"
      value={preference}
      onChange={setPreference}
      options={options.map((option) => ({ ...option, iconOnly: compact }))}
    />
  );
}
