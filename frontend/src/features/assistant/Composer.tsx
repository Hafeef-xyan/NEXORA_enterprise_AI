import { ArrowUp, Square } from "lucide-react";
import {
  useEffect,
  useId,
  useImperativeHandle,
  useRef,
  type FormEvent,
  type KeyboardEvent,
  type Ref,
} from "react";

import { cx } from "@/lib/cx";
import { Button } from "@/ui";

import { MAX_QUESTION_LENGTH, usePlaceholder } from "./usePlaceholder";

const MAX_HEIGHT = 200;

/** What a screen can do with its composer. */
export interface ComposerHandle {
  focus: () => void;
}

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (question: string) => void;
  /** A turn is running in this conversation: offer Stop instead of Send. */
  running?: boolean;
  onStop?: () => void;
  autoFocus?: boolean;
  /** Seconds before the server accepts another question (rate limit). */
  waitSeconds?: number;
  /** Replaces the role's "Ask about…" line, e.g. when a reply is expected. */
  placeholder?: string;
  ref?: Ref<ComposerHandle>;
}

/** Where questions are written. Enter sends, Shift+Enter adds a line. */
export function Composer({
  value,
  onChange,
  onSubmit,
  running = false,
  onStop,
  autoFocus,
  waitSeconds = 0,
  placeholder: placeholderOverride,
  ref,
}: ComposerProps) {
  const inputId = useId();
  const counterId = useId();
  const rolePlaceholder = usePlaceholder();
  const placeholder = placeholderOverride ?? rolePlaceholder;
  const waiting = waitSeconds > 0;
  const ownRef = useRef<HTMLTextAreaElement | null>(null);
  useImperativeHandle(ref, () => ({ focus: () => ownRef.current?.focus() }), []);
  const question = value.trim();
  const nearLimit = value.length > MAX_QUESTION_LENGTH * 0.9;

  // Grow with the text, up to a limit; then scroll inside.
  useEffect(() => {
    const textarea = ownRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, MAX_HEIGHT)}px`;
  }, [value]);

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!question || running || waiting) return;
    onSubmit(question);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.altKey || event.nativeEvent.isComposing) {
      return;
    }
    event.preventDefault();
    submit();
  }

  return (
    <form
      onSubmit={submit}
      className={cx(
        "flex items-end gap-2 rounded-lg border border-rule bg-surface p-2 shadow-sm transition-colors",
        "focus-within:border-brand focus-within:ring-2 focus-within:ring-focus/30",
      )}
    >
      <label htmlFor={inputId} className="sr-only">
        Ask NEXORA
      </label>
      <textarea
        ref={ownRef}
        id={inputId}
        rows={1}
        value={value}
        maxLength={MAX_QUESTION_LENGTH}
        placeholder={placeholder}
        autoFocus={autoFocus}
        aria-describedby={nearLimit ? counterId : undefined}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
        className="max-h-[200px] min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 text-body text-ink outline-none placeholder:text-ink-3 pointer-coarse:text-touch"
      />
      {nearLimit && (
        <span id={counterId} className="self-center text-caption text-ink-3 tabular-nums">
          {value.length} / {MAX_QUESTION_LENGTH}
        </span>
      )}
      {running ? (
        <Button
          type="button"
          onClick={onStop}
          icon={<Square aria-hidden="true" className="size-3.5" fill="currentColor" />}
        >
          Stop
        </Button>
      ) : (
        <Button
          type="submit"
          variant="primary"
          disabled={!question || waiting}
          icon={<ArrowUp aria-hidden="true" className="size-4" />}
        >
          Send
        </Button>
      )}
    </form>
  );
}
