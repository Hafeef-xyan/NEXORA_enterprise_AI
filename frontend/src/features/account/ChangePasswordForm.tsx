import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { session } from "@/features/auth/session";
import { toApiError, type ApiError } from "@/lib/api/errors";
import { Button, Field, Notice, PasswordInput } from "@/ui";

const schema = z
  .object({
    current: z.string().min(1, "Enter your current password."),
    next: z.string().min(1, "Enter a new password."),
    confirm: z.string(),
  })
  .refine((values) => values.confirm === values.next, {
    path: ["confirm"],
    message: "The passwords don’t match.",
  })
  .refine((values) => !values.next || values.next !== values.current, {
    path: ["next"],
    message: "Choose a password different from your current one.",
  });

type Values = z.infer<typeof schema>;

// The API's field names, as they appear in a 422's details.
const API_FIELDS: Record<string, keyof Values> = {
  current_password: "current",
  new_password: "next",
};

/** Change password. The server's length rule is not known here, so
 * its message is shown as it comes back. On success every session
 * ends and the sign-in page says why. */
export function ChangePasswordForm() {
  const [failure, setFailure] = useState<ApiError | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { current: "", next: "", confirm: "" },
  });

  async function onSubmit(values: Values) {
    setFailure(null);
    try {
      await session.changePassword(values.current, values.next);
    } catch (error) {
      const apiError = toApiError(error);
      let placed = false;
      for (const [field, message] of Object.entries(apiError.fieldErrors)) {
        const name = API_FIELDS[field];
        if (name) {
          setError(name, { message });
          placed = true;
        }
      }
      if (!placed) setFailure(apiError);
    }
  }

  return (
    <form noValidate onSubmit={handleSubmit(onSubmit)} className="flex max-w-sm flex-col gap-5">
      {failure && (
        <Notice
          tone="trouble"
          requestId={failure.status >= 500 || failure.status === 0 ? failure.requestId : null}
        >
          {failure.message}
        </Notice>
      )}
      <Field label="Current password" error={errors.current?.message}>
        <PasswordInput autoComplete="current-password" {...register("current")} />
      </Field>
      <Field label="New password" error={errors.next?.message}>
        <PasswordInput autoComplete="new-password" {...register("next")} />
      </Field>
      <Field label="Confirm new password" error={errors.confirm?.message}>
        <PasswordInput autoComplete="new-password" {...register("confirm")} />
      </Field>
      <Button type="submit" variant="primary" loading={isSubmitting} className="self-start">
        Change password
      </Button>
    </form>
  );
}
