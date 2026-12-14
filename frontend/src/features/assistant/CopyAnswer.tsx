import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/ui";

/** Copies an answer's text (its Markdown), or any other text, and
 * says so for a moment. */
export function CopyAnswer({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <Button
      size="sm"
      variant="ghost"
      icon={
        copied ? (
          <Check aria-hidden="true" className="size-4" />
        ) : (
          <Copy aria-hidden="true" className="size-4" />
        )
      }
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
        } catch {
          // Clipboard refused: the text can still be selected by hand.
        }
      }}
    >
      {copied ? "Copied" : label}
    </Button>
  );
}
