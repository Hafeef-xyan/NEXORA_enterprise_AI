import { useRef, useState } from "react";

import { useUser } from "@/features/auth/useSession";
import { DottieGuide } from "@/features/dottie/DottieSpots";
import { Button, Dialog, DialogContent } from "@/ui";

import { tourSteps } from "./steps";

/** The welcome tour: a few cards, and out at any time. */
export default function TourDialog({ onClose }: { onClose: () => void }) {
  const user = useUser();
  const steps = tourSteps(user);
  const [index, setIndex] = useState(0);
  const card = useRef<HTMLDivElement | null>(null);
  const step = steps[index]!;
  const last = index === steps.length - 1;

  function go(to: number) {
    setIndex(to);
    // The new card is read out, title first.
    requestAnimationFrame(() => card.current?.focus({ preventScroll: true }));
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        title={step.title}
        description={`${index + 1} of ${steps.length}`}
        footer={
          <>
            {!last && (
              <Button variant="ghost" className="mr-auto" onClick={onClose}>
                Skip the tour
              </Button>
            )}
            {index > 0 && <Button onClick={() => go(index - 1)}>Back</Button>}
            <Button variant="primary" onClick={() => (last ? onClose() : go(index + 1))}>
              {last ? "Start" : "Next"}
            </Button>
          </>
        }
      >
        <DottieGuide mood={step.mood} agents={step.agents} />
        <div
          ref={card}
          tabIndex={-1}
          role="group"
          aria-label={step.title}
          className="mt-4 min-h-36 text-body text-ink-2 outline-none"
        >
          {step.body}
        </div>
      </DialogContent>
    </Dialog>
  );
}
