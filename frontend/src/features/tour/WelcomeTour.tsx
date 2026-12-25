import { Compass } from "lucide-react";
import { lazy, Suspense, useState } from "react";

import { useUser } from "@/features/auth/useSession";
import { Button } from "@/ui";

import { hasToured, markToured } from "./toured";

// Seen once: nobody downloads it after that.
const TourDialog = lazy(() => import("./TourDialog"));

/** Opens by itself the first time a person signs in on this browser. */
export function WelcomeTour() {
  const { user_id } = useUser();
  const [open, setOpen] = useState(() => !hasToured(user_id));
  if (!open) return null;
  return (
    <Suspense fallback={null}>
      <TourDialog
        onClose={() => {
          markToured(user_id);
          setOpen(false);
        }}
      />
    </Suspense>
  );
}

/** For anyone who skipped it, or wants it again. */
export function ReplayTour() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button
        size="sm"
        className="mt-4"
        icon={<Compass aria-hidden="true" className="size-4" />}
        onClick={() => setOpen(true)}
      >
        Take the tour again
      </Button>
      {open && (
        <Suspense fallback={null}>
          <TourDialog onClose={() => setOpen(false)} />
        </Suspense>
      )}
    </>
  );
}
