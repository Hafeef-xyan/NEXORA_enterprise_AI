import { CalendarClock, CircleCheck, DoorOpen } from "lucide-react";
import type { ReactNode } from "react";

import { Badge, type BadgeTone } from "@/ui";

import { STATUS_LABELS, type EmployeeStatus } from "./employees";

const LOOK: Record<EmployeeStatus, { tone: BadgeTone; icon: ReactNode }> = {
  current: { tone: "good", icon: <CircleCheck aria-hidden="true" className="size-3.5" /> },
  leaving: { tone: "attention", icon: <CalendarClock aria-hidden="true" className="size-3.5" /> },
  left: { tone: "neutral", icon: <DoorOpen aria-hidden="true" className="size-3.5" /> },
};

/** Never colour alone: an icon and the word. */
export function EmployeeStatusBadge({ status }: { status: EmployeeStatus }) {
  return (
    <Badge tone={LOOK[status].tone} icon={LOOK[status].icon}>
      {STATUS_LABELS[status]}
    </Badge>
  );
}
