import { Link, useRouter, type ErrorComponentProps } from "@tanstack/react-router";
import { Compass, LockKeyhole, RefreshCw } from "lucide-react";
import { useState } from "react";

import { branchSummary } from "@/features/auth/branch-scope";
import { roleLabel } from "@/features/auth/permissions";
import { session } from "@/features/auth/session";
import { DottieArt, DottieEmptyState } from "@/features/dottie/DottieSpots";
import { ApiError, toApiError } from "@/lib/api/errors";
import { Button, buttonClass, NexoraMark, Notice, Page, Spinner } from "@/ui";

import { ForbiddenError } from "./forbidden";

/** While the session is being restored on first load. */
export function BootScreen() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 px-6">
      <title>NEXORA</title>
      <NexoraMark />
      <p className="flex items-center gap-2 text-label text-ink-3" role="status">
        <Spinner />
        Checking your session
      </p>
    </main>
  );
}

/** The session could not be checked: the API did not answer. */
export function BootError({ error, reset }: ErrorComponentProps) {
  const router = useRouter();
  const apiError = toApiError(error);
  const [retrying, setRetrying] = useState(false);

  async function retry() {
    setRetrying(true);
    await session.retry();
    setRetrying(false);
    reset();
    await router.invalidate();
  }

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center px-6 py-16">
      <title>Can’t reach NEXORA</title>
      <div className="flex w-full max-w-sm flex-col gap-6">
        <NexoraMark />
        <div className="flex flex-col gap-2">
          <DottieArt mood="sorry" />
          <h1 className="text-heading font-semibold">Can’t reach NEXORA</h1>
          <p className="text-body text-ink-2">
            Your session couldn’t be checked because the NEXORA service didn’t answer. Nothing was
            lost.
          </p>
        </div>
        <Notice tone="trouble" requestId={apiError.requestId}>
          {apiError.message}
        </Notice>
        <Button
          variant="primary"
          loading={retrying}
          icon={<RefreshCw aria-hidden="true" className="size-4" />}
          onClick={retry}
          className="self-start"
        >
          Try again
        </Button>
      </div>
    </main>
  );
}

/** A screen inside the shell failed: refused for this role, or an
 * unexpected error. */
export function RouteError({ error, reset }: ErrorComponentProps) {
  const router = useRouter();

  if (error instanceof ForbiddenError) return <Forbidden error={error} />;

  const apiError = error instanceof ApiError ? error : null;

  async function retry() {
    reset();
    await router.invalidate();
  }

  return (
    <Page title="Something went wrong">
      <div className="flex max-w-lg flex-col gap-5">
        <DottieArt mood="sorry" />
        <h1 className="text-heading font-semibold">Something went wrong</h1>
        <Notice tone="trouble" requestId={apiError?.requestId}>
          {apiError?.message ?? "This screen hit an unexpected error. Try again."}
        </Notice>
        <Button
          icon={<RefreshCw aria-hidden="true" className="size-4" />}
          onClick={retry}
          className="self-start"
        >
          Try again
        </Button>
      </div>
    </Page>
  );
}

function Forbidden({ error }: { error: ForbiddenError }) {
  const state = session.getState();
  const user = state.status === "signed-in" ? state.user : null;
  const role = user ? roleLabel(user.role) : null;
  const permitted =
    !error.item.permission || (user?.permissions.includes(error.item.permission) ?? false);

  if (permitted && error.item.allBranches) {
    return (
      <Page title={error.item.label}>
        <DottieEmptyState
          mood="firm"
          icon={<LockKeyhole aria-hidden="true" />}
          title={`${error.item.label} needs access to every branch`}
          description={
            <>
              It shows data from all branches, and your access covers{" "}
              {user ? branchSummary(user.access) : "only some branches"}. If you need it for your
              work, ask an administrator to change your access level.
            </>
          }
          action={
            <Link to="/" className={buttonClass()}>
              Go to the assistant
            </Link>
          }
        />
      </Page>
    );
  }

  return (
    <Page title={error.item.label}>
      <DottieEmptyState
        mood="firm"
        icon={<LockKeyhole aria-hidden="true" />}
        title={`${error.item.label} isn’t available for your role`}
        description={
          <>
            {role ? `The ${role} role doesn’t include it. ` : null}
            If you need it for your work, ask an administrator to change your role.
          </>
        }
        action={
          <Link to="/" className={buttonClass()}>
            Go to the assistant
          </Link>
        }
      />
    </Page>
  );
}

export function NotFoundPage() {
  return (
    <Page title="Page not found">
      <DottieEmptyState
        mood="curious"
        icon={<Compass aria-hidden="true" />}
        title="This page doesn’t exist"
        description="The link may be mistyped, or the page may have moved."
        action={
          <Link to="/" className={buttonClass()}>
            Go to the assistant
          </Link>
        }
      />
    </Page>
  );
}
