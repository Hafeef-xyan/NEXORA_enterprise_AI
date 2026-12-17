import { zodResolver } from "@hookform/resolvers/zod";
import { Link, useRouterState } from "@tanstack/react-router";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { toApiError, type ApiError } from "@/lib/api/errors";
import { formatClock, useCountdown } from "@/lib/useCountdown";
import { Button, Field, Input, Notice, PasswordInput, type NoticeTone } from "@/ui";

import { AuthHeading, AuthLayout } from "./AuthLayout";
import { session } from "./session";
import { parseSignInSearch, type SignInReason } from "./sign-in-search";

const schema = z.object({
  username: z.string().trim().min(1, "Enter your username or email."),
  password: z.string().min(1, "Enter your password."),
});

type Values = z.infer<typeof schema>;

const REASON_NOTICES: Record<SignInReason, { tone: NoticeTone; title: string; body?: string }> = {
  "session-ended": {
    tone: "attention",
    title: "Your session has ended",
    body: "Sign in again to continue where you left off.",
  },
  "signed-out": { tone: "info", title: "You’re signed out." },
  "signed-out-everywhere": { tone: "good", title: "You’re signed out on every device." },
  "password-changed": {
    tone: "good",
    title: "Password changed",
    body: "Sign in with your new password.",
  },
  "password-set": {
    tone: "good",
    title: "Your password is set",
    body: "Sign in with it now.",
  },
};

/** Sign in. On success the router opens the page the person was
 * going to (see router.tsx); nothing here navigates. */
export function SignInPage() {
  const { reason } = parseSignInSearch(
    useRouterState({ select: (state) => state.location.search }),
  );
  const [failure, setFailure] = useState<ApiError | null>(null);
  const lockout = useCountdown();
  const {
    register,
    handleSubmit,
    resetField,
    setFocus,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { username: "", password: "" },
  });

  async function onSubmit(values: Values) {
    setFailure(null);
    try {
      await session.signIn(values.username, values.password);
    } catch (error) {
      const apiError = toApiError(error);
      if (apiError.status === 401) {
        resetField("password");
        setFocus("password");
      }
      if (apiError.code === "rate_limited" && apiError.retryAfterSeconds) {
        lockout.start(apiError.retryAfterSeconds);
      }
      for (const [field, message] of Object.entries(apiError.fieldErrors)) {
        if (field === "username" || field === "password") setError(field, { message });
      }
      setFailure(apiError);
    }
  }

  const locked = lockout.secondsLeft > 0;
  // A lockout with a known length clears itself when the wait is over.
  const lockoutOver =
    failure?.code === "rate_limited" && failure.retryAfterSeconds !== null && !locked;
  const reasonNotice = reason && !failure ? REASON_NOTICES[reason] : null;

  return (
    <AuthLayout title="Sign in">
      <AuthHeading title="Sign in">
        Ask about your company’s sales, finance, operations, inventory and HR data in plain words,
        and see how each answer was found.
      </AuthHeading>

      <div className="mt-6 empty:hidden">
        {reasonNotice && (
          <Notice tone={reasonNotice.tone} title={reasonNotice.title}>
            {reasonNotice.body}
          </Notice>
        )}
        {failure && !lockoutOver && (
          <FailureNotice error={failure} secondsLeft={lockout.secondsLeft} />
        )}
      </div>

      <form noValidate onSubmit={handleSubmit(onSubmit)} className="mt-6 flex flex-col gap-5">
        <Field label="Username or email" error={errors.username?.message}>
          <Input
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            // Signing in is the only thing to do on this page.
            autoFocus
            {...register("username")}
          />
        </Field>
        <Field label="Password" error={errors.password?.message}>
          <PasswordInput autoComplete="current-password" {...register("password")} />
        </Field>
        <Link
          to="/forgot-password"
          className="-mt-2 self-start text-label font-medium text-brand underline-offset-2 hover:underline focus-visible:underline"
        >
          Forgot your password?
        </Link>
        <Button
          type="submit"
          variant="primary"
          loading={isSubmitting}
          disabled={locked}
          className="mt-1 h-10 w-full"
        >
          Sign in
        </Button>
      </form>

      <p className="mt-6 text-label text-ink-3">
        No account yet? Ask your NEXORA administrator for an invitation.
      </p>
    </AuthLayout>
  );
}

function FailureNotice({ error, secondsLeft }: { error: ApiError; secondsLeft: number }) {
  if (error.code === "rate_limited" && secondsLeft > 0) {
    return (
      <Notice tone="attention" title="Too many failed sign-in attempts">
        {/* The ticking clock is hidden from screen readers, which would
            otherwise read it out every second; they get the wait once. */}
        <span aria-hidden="true">
          You can try again in{" "}
          <span className="font-medium tabular-nums">{formatClock(secondsLeft)}</span>.
        </span>
        <span className="sr-only">You can try again in {error.retryAfterSeconds} seconds.</span>
      </Notice>
    );
  }

  if (error.status === 401) {
    return (
      <Notice tone="trouble" title={error.message}>
        Check both and try again.
      </Notice>
    );
  }

  const unreachable = error.code === "network_error" || error.status >= 500;
  return (
    <Notice
      tone="trouble"
      title={unreachable ? "Can’t reach NEXORA" : "Sign-in didn’t work"}
      requestId={error.requestId}
    >
      {error.message}
    </Notice>
  );
}
