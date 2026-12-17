import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "@tanstack/react-router";
import { MailCheck } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { api, unwrap } from "@/lib/api/client";
import { toApiError, type ApiError } from "@/lib/api/errors";
import { Button, Field, Input, Notice } from "@/ui";

import { AuthHeading, AuthLayout } from "./AuthLayout";

const schema = z.object({
  email: z.string().trim().min(1, "Enter your work email.").email("Enter a whole email address."),
});

type Values = z.infer<typeof schema>;

const backLink =
  "text-label font-medium text-brand underline-offset-2 hover:underline focus-visible:underline";

/** Ask for a reset link. The server answers the same whether or not the
 * email has an account, so this page can't tell either: it only says
 * where to look. */
export function ForgotPasswordPage() {
  const [sent, setSent] = useState<{ email: string; detail: string } | null>(null);
  const [failure, setFailure] = useState<ApiError | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { email: "" } });

  async function onSubmit({ email }: Values) {
    setFailure(null);
    try {
      const reply = await unwrap(api.POST("/api/v1/auth/forgot-password", { body: { email } }));
      setSent({ email, detail: reply.detail });
    } catch (error) {
      setFailure(toApiError(error));
    }
  }

  if (sent) {
    return (
      <AuthLayout title="Check your email">
        <div className="mt-12 flex size-10 items-center justify-center rounded-full bg-brand-soft text-brand">
          <MailCheck aria-hidden="true" className="size-5" />
        </div>
        <h1 className="mt-5 text-heading font-semibold text-ink">Check your email</h1>
        <p className="mt-2 text-body text-ink-2">{sent.detail}</p>
        <p className="mt-4 text-label text-ink-3">
          Sent to <span className="font-medium text-ink-2">{sent.email}</span>. Nothing after a few
          minutes? Check spam, or ask your NEXORA administrator.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3">
          <Link to="/sign-in" className={backLink}>
            Back to sign in
          </Link>
          <button type="button" className={backLink} onClick={() => setSent(null)}>
            Use a different email
          </button>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Reset your password">
      <AuthHeading title="Reset your password">
        Enter the email your account uses. We’ll send a link to choose a new password.
      </AuthHeading>

      {failure && (
        <div className="mt-6">
          <Notice
            tone="trouble"
            title={failure.code === "network_error" ? "Can’t reach NEXORA" : "That didn’t work"}
            requestId={failure.requestId}
          >
            {failure.message}
          </Notice>
        </div>
      )}

      <form noValidate onSubmit={handleSubmit(onSubmit)} className="mt-6 flex flex-col gap-5">
        <Field label="Work email" error={errors.email?.message}>
          <Input
            type="email"
            autoComplete="email"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            {...register("email")}
          />
        </Field>
        <Button type="submit" variant="primary" loading={isSubmitting} className="mt-1 h-10 w-full">
          Send reset link
        </Button>
      </form>

      <p className="mt-6">
        <Link to="/sign-in" className={backLink}>
          Back to sign in
        </Link>
      </p>
    </AuthLayout>
  );
}
