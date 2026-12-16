import { zodResolver } from "@hookform/resolvers/zod";
import { Link, useNavigate, useRouter } from "@tanstack/react-router";
import { CircleCheck, LinkIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { api, unwrap, type Schema } from "@/lib/api/client";
import { isAbortError, toApiError, type ApiError } from "@/lib/api/errors";
import { Button, Field, Notice, PasswordInput, SkeletonText } from "@/ui";

import { AuthHeading, AuthLayout } from "./AuthLayout";
import { linkToken } from "./link-token";
import { session } from "./session";

type Purpose = "password_reset" | "invite";
type LinkInfo = Schema<"PasswordLink">;

type State =
  | { status: "checking" }
  | { status: "unusable" }
  | { status: "failed"; error: ApiError }
  | { status: "ready"; info: LinkInfo };

const schema = z
  .object({
    next: z.string().min(1, "Enter a password."),
    confirm: z.string(),
  })
  .refine((values) => values.confirm === values.next, {
    path: ["confirm"],
    message: "The passwords don’t match.",
  });

type Values = z.infer<typeof schema>;

const textLink =
  "text-label font-medium text-brand underline-offset-2 hover:underline focus-visible:underline";

const timeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  hour: "numeric",
  minute: "2-digit",
});

export function ResetPasswordPage() {
  return <PasswordLinkPage expected="password_reset" />;
}

export function WelcomePage() {
  return <PasswordLinkPage expected="invite" />;
}

/** Choose a password from an emailed link: a reset, or an invitation.
 * The link is checked first, so an expired one says so before anyone
 * types a password. */
function PasswordLinkPage({ expected }: { expected: Purpose }) {
  const router = useRouter();
  const [token] = useState(() => linkToken(router.state.location.hash));
  const [state, setState] = useState<State>(() =>
    token ? { status: "checking" } : { status: "unusable" },
  );
  const [attempt, setAttempt] = useState(0);

  // Drop the token from the address once it has been read.
  useEffect(() => {
    const { pathname, hash } = router.state.location;
    if (hash) void router.navigate({ to: pathname, hash: "", replace: true });
  }, [router]);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    unwrap(
      api.POST("/api/v1/auth/password-link", { body: { token }, signal: controller.signal }),
    ).then(
      (info) => setState({ status: "ready", info }),
      (error: unknown) => {
        if (isAbortError(error)) return;
        const apiError = toApiError(error);
        setState(
          apiError.status === 410 ? { status: "unusable" } : { status: "failed", error: apiError },
        );
      },
    );
    return () => controller.abort();
  }, [token, attempt]);

  const purpose = state.status === "ready" ? (state.info.purpose as Purpose) : expected;
  const title = purpose === "invite" ? "Set up your account" : "Choose a new password";

  return (
    <AuthLayout title={title}>
      {state.status === "checking" && (
        <div role="status" className="mt-12">
          <span className="sr-only">Checking your link…</span>
          <SkeletonText lines={3} />
        </div>
      )}

      {state.status === "unusable" && <Unusable purpose={purpose} />}

      {state.status === "failed" && (
        <>
          <AuthHeading title={title} />
          <div className="mt-6">
            <Notice tone="trouble" title="Can’t check this link" requestId={state.error.requestId}>
              {state.error.message}
            </Notice>
          </div>
          <Button
            className="mt-6"
            onClick={() => {
              setState({ status: "checking" });
              setAttempt((n) => n + 1);
            }}
          >
            Try again
          </Button>
        </>
      )}

      {state.status === "ready" && token && (
        <ChoosePassword
          token={token}
          info={state.info}
          title={title}
          onUnusable={() => setState({ status: "unusable" })}
        />
      )}
    </AuthLayout>
  );
}

function Unusable({ purpose }: { purpose: Purpose }) {
  return (
    <>
      <div className="mt-12 flex size-10 items-center justify-center rounded-full bg-sunk text-ink-2">
        <LinkIcon aria-hidden="true" className="size-5" />
      </div>
      <h1 className="mt-5 text-heading font-semibold text-ink">This link can’t be used</h1>
      <p className="mt-2 text-body text-ink-2">
        It has expired or was already used. Each link works once, and only for a short time.
      </p>
      {purpose === "invite" ? (
        <p className="mt-4 text-label text-ink-3">
          Ask your NEXORA administrator to send a new invitation. If you already chose a password,
          sign in with it.
        </p>
      ) : (
        <p className="mt-6">
          <Link to="/forgot-password" className={textLink}>
            Send a new reset link
          </Link>
        </p>
      )}
      <p className="mt-4">
        <Link to="/sign-in" className={textLink}>
          Go to sign in
        </Link>
      </p>
    </>
  );
}

function ChoosePassword({
  token,
  info,
  title,
  onUnusable,
}: {
  token: string;
  info: LinkInfo;
  title: string;
  onUnusable: () => void;
}) {
  const navigate = useNavigate();
  const [failure, setFailure] = useState<ApiError | null>(null);
  /** Someone else is signed in here: the username, once the password is set. */
  const [otherAccount, setOtherAccount] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { next: "", confirm: "" } });

  async function onSubmit({ next }: Values) {
    setFailure(null);
    try {
      await unwrap(
        api.POST("/api/v1/auth/password-link/use", { body: { token, new_password: next } }),
      );
      // The sign-in page sends anyone already signed in to the home page,
      // so first deal with a session in this browser.
      await session.restore().catch(() => undefined);
      const current = session.getState();
      if (current.status === "signed-in") {
        if (current.user.username !== info.username) {
          setOtherAccount(current.user.username);
          return;
        }
        // The server just ended every session of this account; end it here too.
        await session.signOut().catch(() => undefined);
      }
      await navigate({ to: "/sign-in", search: { reason: "password-set" } });
    } catch (error) {
      const apiError = toApiError(error);
      if (apiError.status === 410) return onUnusable();
      const fieldMessage = apiError.fieldErrors.new_password;
      if (apiError.status === 400 || fieldMessage) {
        setError("next", { message: fieldMessage ?? apiError.message });
        return;
      }
      setFailure(apiError);
    }
  }

  const invite = info.purpose === "invite";

  async function switchAccount() {
    setSwitching(true);
    await session.signOut().catch(() => undefined);
    await navigate({ to: "/sign-in", search: { reason: "password-set" } });
  }

  if (otherAccount) {
    return (
      <>
        <div className="mt-12 flex size-10 items-center justify-center rounded-full bg-good-soft text-good">
          <CircleCheck aria-hidden="true" className="size-5" />
        </div>
        <h1 className="mt-5 text-heading font-semibold text-ink" tabIndex={-1} autoFocus>
          Your password is set
        </h1>
        <p className="mt-2 text-body text-ink-2">
          This browser is signed in as <span className="font-medium text-ink">{otherAccount}</span>.
          Sign out to sign in as <span className="font-medium text-ink">{info.username}</span>.
        </p>
        <div className="mt-6 flex flex-wrap gap-2">
          <Button variant="primary" loading={switching} onClick={() => void switchAccount()}>
            Sign out and continue
          </Button>
          <Button onClick={() => void navigate({ to: "/" })}>Stay as {otherAccount}</Button>
        </div>
      </>
    );
  }

  return (
    <>
      <AuthHeading title={invite ? "Welcome to NEXORA" : title}>
        {invite
          ? "Choose a password to finish setting up your account."
          : "Choose a new password. Saving it signs you out on every device."}
      </AuthHeading>

      <dl className="mt-6 grid grid-cols-[6rem_1fr] gap-y-1.5 rounded-md border border-rule bg-surface px-4 py-3 text-ui">
        <dt className="text-ink-3">Username</dt>
        <dd className="truncate font-medium text-ink">{info.username}</dd>
        <dt className="text-ink-3">Email</dt>
        <dd className="truncate text-ink-2">{info.email}</dd>
      </dl>

      {failure && (
        <div className="mt-6">
          <Notice tone="trouble" title="Your password wasn’t saved" requestId={failure.requestId}>
            {failure.message}
          </Notice>
        </div>
      )}

      <form noValidate onSubmit={handleSubmit(onSubmit)} className="mt-6 flex flex-col gap-5">
        {/* For password managers: which account this password belongs to. */}
        <input type="text" autoComplete="username" value={info.username} readOnly hidden />
        <Field label={invite ? "Password" : "New password"} error={errors.next?.message}>
          <PasswordInput autoComplete="new-password" autoFocus {...register("next")} />
        </Field>
        <Field label="Confirm password" error={errors.confirm?.message}>
          <PasswordInput autoComplete="new-password" {...register("confirm")} />
        </Field>
        <Button type="submit" variant="primary" loading={isSubmitting} className="mt-1 h-10 w-full">
          {invite ? "Set password" : "Save new password"}
        </Button>
      </form>

      <p className="mt-4 text-label text-ink-3">
        This link works once, until {timeFormat.format(new Date(info.expires_at))}.
      </p>
    </>
  );
}
